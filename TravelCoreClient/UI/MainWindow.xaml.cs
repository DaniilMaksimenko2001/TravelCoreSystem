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

namespace TravelCoreClient
{
    public partial class MainWindow : Window
    {
        public MainWindow()
        {
            InitializeComponent();

            NavigationMenu.Visibility = Visibility.Collapsed;
            MainFrame.Navigate(new LoginPage());
        }

        public void ShowMainInterface()
        {
            NavigationMenu.Visibility = Visibility.Visible;
            MainFrame.Navigate(new MainPage());
        }
    }
}