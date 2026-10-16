using System.Text;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Data;
using System.Windows.Documents;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Navigation;
using System.Windows.Shapes;
using TravelCoreClient.Services;

namespace TravelCoreClient
{
    public partial class MainWindow : Window
    {
        public MainWindow()
        {
            InitializeComponent();

            Session.Changed += OnSessionChanged;
            Closed += (_, _) => Session.Changed -= OnSessionChanged;

            OnSessionChanged();   // при запуске покажет LoginPage
        }

        private void OnSessionChanged()
        {
            // Changed может прийти из фонового потока (401 в HttpClient)
            Dispatcher.Invoke(() =>
            {
                if (Session.IsAuthenticated) ShowMainInterface();
                else ShowLogin();
            });
        }

        public void ShowMainInterface()
        {
            NavigationRow.Height = new GridLength(80);
            NavigationMenu.ApplyRole();
            NavigationMenu.Visibility = Visibility.Visible;
            MainFrame.Navigate(new MainPage());
        }

        public void ShowLogin()
        {
            NavigationRow.Height = new GridLength(0);
            NavigationMenu.Visibility = Visibility.Collapsed;
            MainFrame.Navigate(new LoginPage());
        }
    }
}