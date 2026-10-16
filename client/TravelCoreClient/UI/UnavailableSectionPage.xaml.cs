using System.Windows;
using System.Windows.Controls;

namespace TravelCoreClient
{
    public partial class UnavailableSectionPage : Page
    {
        public UnavailableSectionPage(string title, string subtitle, bool showBookingSteps = false)
        {
            InitializeComponent();
            PageTitle.Text = title;
            PageSubtitle.Text = subtitle;
            BookingStepsPanel.Visibility = showBookingSteps ? Visibility.Visible : Visibility.Collapsed;
        }
    }
}
